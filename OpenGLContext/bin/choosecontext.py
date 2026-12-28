#! /usr/bin/env python
'''Choose the window system a context opens on when nothing names one
'''
from typing import Any
from OpenGLContext import testingcontext, windowsystem
#: The backend is chosen at run time, so the class this subclasses is not
#: one a checker can name -- which is what Any says here.
BaseContext: Any = testingcontext.getInteractive()
from OpenGLContext.scenegraph.basenodes import *
from vrml.vrml97 import nodetypes
from OpenGLContext.events import mouseevents
from gettext import gettext as _

class ChoiceContext( BaseContext ):
    currentChoice = 0
    def loadChoices( self ) -> list[tuple[int, str]]:
        """The registered window systems, numbered"""
        return list(enumerate(windowsystem.registered()))
    def nameForContextType( self, index: int ) -> str:
        """The backend name choice *index* stands for, or '' where there is none"""
        if index > -1:
            return self.choices[index][1]
        return ''
    def setSavedText( self, index: int ) -> int:
        self.savedChoice = self.currentChoice
        self.savedText.string = [ _('Current: %s')%(
            self.nameForContextType( self.savedChoice )
        )]
        return self.savedChoice
    def OnInit( self ) -> None:
        """Setup callbacks and build geometry for rendering"""
        self.choices = self.loadChoices()
        print('Available Contexts', self.choices)
        current = self.getDefaultContextType()
        for i,name in self.choices:
            if name == current:
                self.currentChoice =  self.savedChoice = i
        fontStyle = FontStyle3D(
            size = 1,
            family = "SERIF",
            justify = "CENTER",
            renderBack = False,
            renderSides = False,
        )
        navFontStyle = FontStyle3D(
            size = 2,
            family = "SANS",
            justify = "CENTER",
            renderBack = False,
            renderSides = False,
        )
        self.previousButton = self.button( _('<'), navFontStyle, (2,2) )
        self.nextButton = self.button( _('>'), navFontStyle, (2,2) )
        self.saveButton = self.button( _('Save'), fontStyle, (3,1.5) )
        self.currentChoiceText = Text(
            string=[self.choices[self.currentChoice][1]],
            fontStyle = fontStyle,
        )
        self.savedText = Text(
            string=[''],
            fontStyle = fontStyle,
        )
        self.setSavedText( self.currentChoice )

        self.sg = sceneGraph(
            children = [
                SimpleBackground( color = (0,0,.25) ),
                Transform(
                    translation = (0,2,0),
                    children = [
                        Shape(
                            geometry = self.currentChoiceText,
                        ),
                    ],
                ),
                Transform(
                    translation = (-4,-1.5,0),
                    children = [
                        self.previousButton,
                    ],
                ),
                Transform(
                    translation = (4,-1.5,0),
                    children = [
                        self.nextButton,
                    ],
                ),
                Transform(
                    translation= (0,-1,0),
                    children = [self.saveButton],
                ),
                Transform(
                    translation= (0,-3,0),
                    children = [
                        Shape(
                            geometry = self.savedText,
                        ),
                    ],
                ),
            ],
        )
        for button, function in (
            (self.previousButton, self.OnPrevious),
            (self.nextButton, self.OnNext),
            (self.saveButton, self.OnSave),
        ):
            self.addEventHandler(
                'mousebutton', node=button, button=0, state=0, function=function,
            )

    def button( self, label: str, fontStyle: Any, size: tuple[float, float] ) -> Any:
        """A MouseOver of ``label`` on a plate of ``size``, which is what a click has to hit"""
        text = Text( string=[label], fontStyle=fontStyle )
        def look( textColor: tuple[float, float, float], plateColor: tuple[float, float, float] ) -> Any:
            return Group(
                children = [
                    Shape(
                        geometry = text,
                        appearance = Appearance( material = Material( diffuseColor = textColor ) ),
                    ),
                    Transform(
                        translation = (0,.4*fontStyle.size,-.1),
                        children = [
                            Shape(
                                geometry = Box( size=(size[0],size[1],.01) ),
                                appearance = Appearance( material = Material( diffuseColor = plateColor ) ),
                            ),
                        ],
                    ),
                ],
            )
        return MouseOver(
            choice = [ look( (0,.5,0), (.05,.05,.3) ), look( (0,1,0), (.1,.1,.4) ) ],
            whichChoice = 0,
        )

    def OnNext( self, event: Any ) -> None:
        """Clicked the next button"""
        self.currentChoice += 1
        self.currentChoice = self.currentChoice % len( self.choices )
        self.currentChoiceText.string = self.choices[self.currentChoice][1]
        self.triggerRedraw(1)
    def OnPrevious( self, event: Any ) -> None:
        """Clicked the previous button"""
        self.currentChoice -= 1
        self.currentChoice = self.currentChoice % len( self.choices )
        self.currentChoiceText.string = self.choices[self.currentChoice][1]
        self.triggerRedraw(1)
        
    def OnSave( self, event: Any ) -> None:
        """Save current choice to the preferences file"""
        self.setDefaultContextType( self.choices[self.currentChoice][1] )
        self.setSavedText( self.currentChoice )
        self.triggerRedraw(1)

def main() -> Any:
    """Mainloop redirecting to context's mainloop for operations"""
    return ChoiceContext.ContextMainLoop()

if __name__ == "__main__":
    main()
